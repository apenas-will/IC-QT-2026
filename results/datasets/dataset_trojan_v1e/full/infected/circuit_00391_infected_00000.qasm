OPENQASM 2.0;
include "qelib1.inc";
gate mcphase(param0) q0,q1 { cp(3*pi/2) q0,q1; }
qreg q[4];
csx q[2],q[1];
u(0,0,-pi/2) q[1];
cx q[0],q[1];
u(0,0,pi/2) q[1];
h q[1];
mcphase(3*pi/2) q[3],q[1];
h q[1];
cx q[3],q[0];
cx q[0],q[2];
csx q[2],q[1];
cx q[1],q[2];
cx q[2],q[0];
x q[3];
cx q[1],q[3];
