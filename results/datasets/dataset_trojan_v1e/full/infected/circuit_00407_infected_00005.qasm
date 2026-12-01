OPENQASM 2.0;
include "qelib1.inc";
gate mcphase(param0) q0,q1 { cp(3*pi/2) q0,q1; }
qreg q[3];
cx q[2],q[1];
h q[2];
mcphase(3*pi/2) q[0],q[2];
h q[2];
h q[2];
u(0,0,-pi/2) q[2];
cx q[0],q[2];
u(0,0,pi/2) q[2];
mcphase(3*pi/2) q[1],q[2];
cx q[0],q[1];
h q[2];
csx q[1],q[2];
cx q[2],q[1];
cx q[0],q[1];
