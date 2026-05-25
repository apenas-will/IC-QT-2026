OPENQASM 2.0;
include "qelib1.inc";
gate mcphase(param0) q0,q1 { cp(3*pi/2) q0,q1; }
gate mcphase_135046782457552(param0) q0,q1 { cp(pi/4) q0,q1; }
qreg q[4];
csx q[2],q[1];
h q[1];
cx q[3],q[0];
cx q[0],q[2];
mcphase(3*pi/2) q[3],q[1];
h q[1];
csx q[2],q[1];
mcphase_135046782457552(pi/4) q[2],q[1];
cx q[1],q[3];
x q[1];
cx q[1],q[2];
cx q[2],q[0];
